"""Shared query policy for command line, candidate capture and stdio MCP."""
from __future__ import annotations

from .attribution import binds, qualify, safe
from .common import IntegrityError, simple_id
from .date_scope import parse_scope
from .learning import timeline
from .loop import Loop
from .notebook import Book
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
        result = super().ask(a)
        result['engine'] = '4.1-local'
        k = result['knowledge']
        if k['status']=='reviewed':
            result['warnings'].append('已复核的是原推论。本次问题是否适用仍需核对原件、范围和例外。')
        elif k.get('options'):
            result['warnings'].append('列出同一主体的事项和适用范围，仅供导航。先核对问题，匹配后才可指定 topic 和 scope 复查。')
        elif k['status'] in ('scope_required','suspended','sync_required','ambiguous','insufficient_budget'):
            result['warnings'].append('未采用推论。原文仍可能包含过期或不适用的说法。')
        return result

    def select(self,a,base,budget,guard):
        def plain(status, check=None):
            return fit(base,budget),dict(state=status),dict(knowledge=dict(status=status)),check

        if guard or a.get('strategy')=='off':
            return plain(guard or 'off')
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
            if summary.get('options'):
                return fit(base,budget),dict(state=summary['status']),dict(knowledge=summary),verification
            if summary['status']!='unmatched':
                return plain(summary['status'],verification)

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
