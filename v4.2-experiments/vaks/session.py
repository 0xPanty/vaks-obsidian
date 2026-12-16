"""Shared query policy for command line, candidate capture and stdio MCP."""
from __future__ import annotations

from .attribution import binds, qualify, safe
from .common import IntegrityError, simple_id
from .date_scope import parse_scope
from .learning import timeline
from .loop import Loop
from .notebook import Book
from .version42 import RELEASE
from .transfer import fit, original, pack


class Session(Loop):
    def __init__(self, ws, bank='pilot', write=False):
        self.partition = simple_id(bank)
        super().__init__(ws,'v4-'+bank,write)

    def guard(self,a,base):
        if base['mode']=='quote':
            return 'quote'
        return super().guard(a,base)

    def ask(self, a):
        from .disclosure42 import Unavailable
        try:
            result = super().ask(a)
        except Unavailable:
            # Preserve the legacy status without issuing a receipt, old
            # answer or unverified search packet on a damaged/stale bank.
            result=dict(hits=[],used=0,warnings=[],knowledge=dict(status='sync_required'))
        from .trace import diagnosis
        result['engine'] = '4.2-local'
        result['release'] = RELEASE
        if result.get('history_lookup'):
            result['warnings'].append('按所选主体和事项找到了历史记录。可按编号回看，不能据此断定这次适用。')
        k = result['knowledge']
        result['diagnosis'] = diagnosis(k['status'], k.get('guard_reason'))
        if k['status']=='reviewed':
            result['warnings'].append('已复核的是原推论。本次问题是否适用仍需核对原件、范围和例外。')
        elif k.get('options'):
            result['warnings'].append('列出同一主体的事项和适用范围，仅供导航。先核对问题，匹配后才可指定 topic 和 scope 复查。')
        elif k['status'] in ('scope_required','suspended','sync_required','ambiguous','insufficient_budget'):
            result['warnings'].append('未采用推论。原文仍可能包含过期或不适用的说法。')
        return result

    def _history_pointer(self,book,a,ticket=None):
        """A name and topic can route to a record, never to a fact.

        Restrict this shortcut to the user's selected fields. Deliberately
        omit the claim, quotations, reasons, scope text and proof details.
        Any future open by identifier goes through trace's current guard.
        """
        from .trace import trace
        from .query_intent import pointer_conflict
        if not book.path.is_file():
            return None
        request=dict(subject=a['subject'],topic=a['topic'],question=a['question'],limit=3)
        try:
            result=trace(book,request)
        except IntegrityError:
            return None
        if ticket and result['current_revision']!=ticket[0]:
            raise IntegrityError('查阅时版本已变化，请重查')
        # Only examine rows that passed trace's current access checks. A
        # deliberate history request remains independent of current scope.
        rows = result['items']
        if ticket:
            rows = [r for r in rows if not pointer_conflict(
                book.nodes[r['id']]['decision'], a['question'], a.get('scope'))]
        hits=[dict(id=r['id'], topic=r['topic'], status=r['now']['status'],
                   command='trace', request={'target':r['id']},usable_now=False,fact_authority=False)
              for r in rows]
        if not hits:
            return None
        return dict(mode='history',status='choose_record',items=hits,omitted=result['omitted'],
                    current_revision=result['current_revision'],usable_now=False,
                    applicability_checked=False,fact_authority=False)

    def select(self,a,base,budget,guard):
        from .scope42 import kind
        if a.get('mode') not in ('history','quote'):
            base=[r for r in base if kind(self.ws.snapshot.notes[r['doc_id']])
                  not in ('derived','fiction','context','question')]
        def plain(status, check=None, reason=None):
            knowledge = dict(status=status)
            if reason:
                knowledge['guard_reason'] = reason
            return fit(base,budget),dict(state=status),dict(knowledge=knowledge),check

        if guard or a.get('strategy')=='off':
            response=plain(guard or 'off')
            if guard=='history' and a.get('strategy')!='off' and a.get('mode')!='quote':
                from .query_intent import forward_only
                if a.get('mode')!='history' and forward_only(a['question']):
                    return plain('explicit_scope',reason='relative_period')
                book=Book(self.ws,a['domain'],self.partition)
                nav=self._history_pointer(book,a)
                if nav:
                    response[2]['history_lookup']=nav
                    ticket=[nav['current_revision'],book.version]
                    return (*response[:3],lambda: book.confirm(ticket))
            return response
        if a.get('mode')=='quote' or parse_scope(a['question'],timeline(self.ws)[1]):
            return plain('explicit_scope')
        book=Book(self.ws,a['domain'],self.partition)
        verification = None
        summary = dict(status='unmatched')
        if book.path.is_file():
            try:
                summary, refs, ticket = book.find(a)
            except IntegrityError:
                return plain('sync_required')
            verification = lambda: book.confirm(ticket)
            if summary['status']=='reviewed':
                leads = [original(self.ws,r['doc_id'],r['start'],r['end'],'reviewed_evidence')
                         for r in refs]
                if sum(len(h['text']) for h in leads)>budget:
                    return plain('insufficient_budget',verification)
                hits = pack(self.ws,base,leads,budget)
                summary['citations'] = {key:'S'+str(i) for i,key in enumerate(summary['roots'],1)}
                return hits,dict(state='evidence_only'),dict(knowledge=summary),verification
            if summary['status']!='unmatched':
                response=plain(summary['status'],verification,summary.get('reason'))
                if summary.get('options'):
                    response[2]['knowledge']=summary
                if (summary['status'] in ('ambiguous','scope_required','suspended')
                        and summary.get('reason') not in ('different_scope','modified_subject','other_subject')):
                    nav=self._history_pointer(book,a,ticket)
                    if nav:
                        response[2]['history_lookup']=nav
                return response

        hits, memory, _, _ = super().select(a,base,budget,guard)
        if memory.get('state')=='applied':
            if not binds(a['subject'],a['question']):
                return plain('ambiguous',verification)
            chosen=[h for h in hits if h['origin'] in ('path','method')]
            if verification and not book.permits_navigation(chosen):
                return plain('needs_review',verification)
            signals=qualify(self.ws,a['domain'],a['subject'],chosen)
            if (memory.get('kind')=='method' or any(h['origin']=='method' for h in chosen)) and not safe(signals):
                return plain('needs_review',verification)
            if set(signals).intersection({'competing_notice','supersession','version_risk','name_collision','period_uncertain'}):
                return plain('needs_review',verification)
            memory['association']=signals
        return hits,memory,dict(knowledge=summary),verification
