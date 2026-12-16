"""AI5 research candidates live in trial_views, never in the approval DAG."""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from . import progress42 as progress
from .folio42 import exposed, independent
from .ideas42 import _append, _history, _pointer, _restore
from .initiative42 import NO_AUTHORITY, _line
from .learning import hash_text, require
from .scope42 import key
from .workspace import params


@dataclass
class Head:
    row: dict
    mark: dict
    readable: bool
    past: list

    def card(self):
        p = self.row['proposal']
        return dict(sources=sorted({x['source'] for x in self.row['origins'].values()}),
                    topic=p['topic'],check=p['check'],risk=p['risk'],open=p['kind']=='question',
                    through=self.mark['through'])

    def hint(self,name,cat):
        require(self.readable and self.row['proposal'],'历史观点不可查看。')
        return dict(id=name,**self.row['proposal'],needs_review=self.mark['inventory']!=cat.token)


def heads(b,grant,rows):
    """Bind both view and checkpoint heads to the completed transaction receipt."""
    expected = {}
    for event in rows:
        if event['op']=='finish' and event['scope']==grant.ident(b):
            for entry in event['summary']['views']:
                expected[entry['chain']] = entry
    result = {}
    for n,(chain,entry) in enumerate(expected.items(),1):
        past = _history(b,chain)
        require(past and past[-1]['version']==entry['version'] and
                all(v.get('ai5')==grant.ident(b) for v in past),'观点与研究回执不一致。')
        latest = past[-1]
        mark = progress.last(b,latest)
        require(mark['id']==entry['check'],'检查与研究回执不一致。')
        visible = (exposed(b,grant,latest['revision'],latest['inputs']) and
                   exposed(b,grant,mark['checked_at'],mark['inputs']))
        result['v'+str(n)] = Head(latest,mark,visible,past)
    return result


def _plain(text):
    return ''.join(c for c in unicodedata.normalize('NFKC',text).casefold() if c.isalnum())


def _clause(sheet,quote):
    """Stable under title changes and alternate excerpts of one sentence."""
    raw = sheet.page.text
    i = raw.index(quote)
    j = i+len(quote)
    stop = re.compile(r'[。！？\n.!?]')
    before = list(stop.finditer(raw,0,i))
    after = stop.search(raw,max(j-1,i))
    start = before[-1].end() if before else 0
    end = after.end() if after else len(raw)
    return hash_text([sheet.source,_plain(raw[start:end])])


def basis(b,available,raw):
    require(type(raw) is list and raw and len(raw)<=80,'提议必须有读过的原件。')
    refs,spans,used,reasons = {},set(),[],{}
    for n,item in enumerate(raw,1):
        params(item,('id','quote','why'))
        sheet = available.get(item['id'])
        require(sheet and sheet.eligible,'待问行、历史或未读材料不能作证。')
        quote = item['quote']
        require(type(quote) is str and _plain(quote) and quote==quote.strip() and
                quote in sheet.page.text and sheet.page.text.count(quote)==1,'引文不在已读原件中或不唯一。')
        span = _clause(sheet,quote)
        tag = 's'+str(n)
        why = _line(item['why'],280)
        refs[tag] = _pointer(b,sheet.anchor,quote,'clue',interpretation=why)
        reasons[tag] = why
        spans.add(span)
        used.append(sheet)
    return refs,sorted(spans),used,reasons


def _evidence_overlap(prior,aliases):
    # Coinciding grounds cannot establish a second independent claim by
    # paraphrase. A named contrast or split is evaluated separately.
    return any(set(a)==set(aliases) for a in prior if a)


def direction_pages(b,grant,cat,item):
    """Reopen a lead only while its actual conditions still resolve uniquely."""
    if not exposed(b,grant,item['revision'],item['inputs']):
        return set()
    docs = {key(b,d):d for d in b.cp['files']}
    grounded,required = set(),set()
    for pointer in item['origins'].values():
        original = _restore(b,pointer,item['generation'],docs)
        quote = original['quote']
        current = [s for s in cat.sheets if s.source==pointer['source'] and s.eligible
                   and quote in s.page.text]
        if len(current)!=1 or current[0].page.text.find(quote)!=current[0].page.text.rfind(quote):
            return set()
        grounded.add(_clause(current[0],quote))
        required.add(current[0].page.id)
    return required if grounded and hash_text(sorted(grounded))==item['id'] else set()


def direction_visible(b,grant,cat,item):
    """Do not lose a verified, unanswered condition just because its title moved."""
    return bool(direction_pages(b,grant,cat,item))


def _proposal(item,grant):
    fields = ('topic','kind','idea','scope','risk','check')
    p = {k:_line(item[k],100 if k=='topic' else 480) for k in fields}
    require(p['kind'] in ('observation','hypothesis','question','method','inspiration')
            and (p['kind']!='inspiration' or grant.world=='fiction'),'研究用途不符。')
    require(all(_plain(p[k]) for k in fields),'请说明条件、反例和核查。')
    return p


def inspect(b,grant,cat,all_heads,shown,pages,changed,inputs,raw):
    """Validate a proposal set before ANY write. Do not assert entailment."""
    params(raw,('actions','reason'),('next',))
    why = _line(raw['reason'],600)
    require(type(raw['actions']) is list and len(raw['actions'])<=80,'提议格式或规模超出上限。')
    available = {s.page.id:s for s in cat.sheets if s.page.id in pages}
    known = [v for h in all_heads.values() for v in h.past if v['proposal']]
    sealed = [v for h in all_heads.values() if not h.readable or h.row['proposal'] is None
              for v in h.past if v['proposal']]
    updates,skips,touched = [],[],set()
    for index,item in enumerate(raw['actions']):
        params(item,('action','delta'),('target','kind','topic','idea','scope','risk','check','basis','contrast'))
        action = item['action']
        require(action in ('new','revise','keep','defer','counter','split','withdraw'),'未知观点动作。')
        delta = _line(item['delta'],480)
        target = item.get('target','')
        if action=='new':
            require(not target,'新观点不可暗改旧版。')
        elif type(target) is not str or target not in shown:
            # A source identifier is not a writable parent. Do not coerce
            # this to a new claim. Other, independently grounded actions may
            # proceed, while this job remains explicitly incomplete.
            skips.append(dict(index=index,reason='invalid_parent'))
            continue
        old = all_heads.get(target)
        if action in ('revise','keep','withdraw','defer'):
            require(target not in touched,'同一旧版不得多次提交。')
            touched.add(target)
        if action=='defer':
            skips.append(dict(index=index,target=target,reason='deferred'))
            continue
        required = {'topic','kind','idea','scope','risk','check'} if action not in ('keep','withdraw') else set()
        missing_fields = sorted((required|{'basis'})-item.keys())
        if missing_fields:
            skips.append(dict(index=index,target=target,reason='missing_fields',fields=missing_fields))
            continue
        refs,aliases,used,reasons = basis(b,available,item['basis'])
        families = independent(used)
        must = set(changed)
        if old:
            must.update(old.card()['sources'])
            # A voluntary review has no import of its own. Ordinary syncs
            # may nevertheless have added an unlinked exception since this
            # particular parent was last checked. Do not advance its mark
            # on prior evidence alone or fabricate a new import event.
            must.update(cat.differences(old.mark['members']))
        if action in ('keep','revise','withdraw'):
            # A missing paragraph is never evidence that a file had no effect.
            missing = [s.page.id for s in cat.sheets if s.source in must and s.page.id not in pages]
            if missing or cat.blocked:
                skips.append(dict(index=index,target=target,reason='incomplete',omitted=missing))
                continue
            if action=='keep':
                prior = set(old.card()['sources'])
                if not prior <= {s.source for s in used} or not set(old.row['grounds'])<=set(aliases):
                    skips.append(dict(index=index,target=target,reason='missing_prior_proof'))
                    continue
                updates.append(dict(action=action,target=target,delta=delta,
                                    previous=old,row=None,inputs=inputs))
                continue
        previous = old if action in ('revise','withdraw') else None
        chain = previous.row['chain'] if previous else ''
        contrast = _line(item['contrast'],360) if item.get('contrast') else ''
        p = None if action=='withdraw' else _proposal(item,grant)
        if p:
            require(families>0 and (families>=2 or p['kind'] not in ('method','hypothesis')),
                    '同源资料不能合证。')
            comparable = [r for r in known if r['chain']!=chain]
            same = [r for r in comparable if _plain(r['proposal']['idea'])==_plain(p['idea'])]
            same_topic = [r for r in comparable if _plain(r['proposal']['topic'])==_plain(p['topic'])]
            protected = [r for r in sealed if r in same or r in same_topic
                         or _evidence_overlap([r['grounds']],aliases)]
            if protected or same:
                skips.append(dict(index=index,reason='protected_or_duplicate'))
                continue
            if action in ('counter','split'):
                require(contrast and _plain(contrast) and
                        _plain(p['idea'])!=_plain(old.row['proposal']['idea']),
                        '并列或拆分必须明确与旧观点的区别。')
            elif action=='new' and (same_topic or _evidence_overlap(
                    (r['grounds'] for r in comparable),aliases)):
                skips.append(dict(index=index,reason='ambiguous_or_paraphrase'))
                continue
            if previous and (_plain(p['idea'])==_plain(old.row['proposal']['idea']) or
                    aliases==old.row['grounds'] and not contrast):
                skips.append(dict(index=index,target=target,reason='no_substantive_change'))
                continue
        if not chain:
            chain = 'ai5:'+hash_text([grant.ident(b),aliases,_plain(p['topic']),action,
                                      old.row['version'] if old else ''])
            if any(r['chain']==chain for r in known):
                skips.append(dict(index=index,reason='duplicate_chain'))
                continue
        row = dict(bank=b.identity,ai5=grant.ident(b),chain=chain,
                   parent=previous.row['version'] if previous else None,
                   revision=b.seq,generation=b.version[0],inputs=inputs,origins=refs,
                   grounds=aliases,families=families,proposal=p,decision=action,delta=delta,
                   reasons=reasons,contrast=contrast,
                   compared=old.row['version'] if old and not previous else None)
        updates.append(dict(action=action,target=target,delta=delta,previous=previous,row=row,inputs=inputs))
        if p:
            known.append(row)
    directions = []
    leads = raw.get('next',[])
    require(type(leads) is list and len(leads)<=20,'待追问题格式不符。')
    for item in leads:
        params(item,('issue','check','basis'))
        refs,grounds,used,reasons = basis(b,available,item['basis'])
        # The question title and its paraphrases cannot renew a consumed task.
        directions.append(dict(id=hash_text(grounds), issue=_line(item['issue'],240),
                               check=_line(item['check'],240),origins=refs,inputs=inputs,
                               revision=b.seq,generation=b.version[0]))
    return dict(updates=updates,skipped=skips,directions=directions,reason=why,
                candidates=len(raw['actions']))


def publish(b,cat,review):
    """Append changed versions, or only the checkpoint for a supported keep."""
    scan = dict(through=b.seq,day=b.version[2][1],members=cat.members,signature=cat.token)
    views,stored = [],0
    for update in review['updates']:
        old = update['previous']
        if old:
            require(progress.last(b,old.row)['id']==old.mark['id'],'父版复核已前进。')
        row = update['row']
        if row:
            version,size = _append(b,row)
            chain = row['chain']
            stored += size
        else:
            chain,version = old.row['chain'],old.row['version']
        stored += progress.append(b,chain,old.mark if old else None,version,scan,update['action'],
                                  [hash_text(update['delta'])],update['inputs'])
        check = progress.markers(b,chain)[-1]['id']
        views.append(dict(chain=chain,version=version,check=check,action=update['action']))
    return views,stored


def readable_history(b,grant,cat,rows,*,archive=False):
    docs = {key(b,d):d for d in b.cp['files']}
    result = []
    for name,h in heads(b,grant,rows).items():
        candidates = h.past if archive else [h.row]
        for r in candidates:
            now = (h.readable and h.mark['inventory']==cat.token and r==h.row
                   and r['proposal'] is not None and not cat.blocked)
            if not archive and not now:
                continue
            if not exposed(b,grant,r['revision'],r['inputs']):
                continue
            refs = {t:_restore(b,v,r['generation'],docs) for t,v in r['origins'].items()}
            result.append(dict(id=name,chain=r['chain'],version=r['version'],proposal=r['proposal'],
                               decision=r['decision'],revision=r['revision'],delta=r['delta'],
                               parent=r['parent'],compared=r['compared'],contrast=r['contrast'],
                               families=r['families'],quotes=refs,meaning=r['reasons'],
                               historical_only=not now,located=True,**NO_AUTHORITY))
    return result
