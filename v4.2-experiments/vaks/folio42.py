"""AI5 project inventory, effective sources, semantic packets and impact selection.

The bank's ordinary sync is the only source journal. A scoped index contains
only document identifiers. Content, permission and time are checked afresh.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from collections import Counter,defaultdict
from datetime import date
import re

from .association import _origins, eligible_span
from .attribution import period_check
from .cellproof import markup_risks
from .changefeed import _calendar, _can_show
from .common import canonical, parse_message
from .constraints42 import paragraphs
from .initiative42 import _hint, _line
from .learning import hash_text, require, sensitive_text, text_of
from .lens42 import Page, terms
from .policy import validity
from .scope42 import continuous, generated, key, kind, lead, partitions, received_days, whole
from .trail42 import _original

INDEX = """CREATE TABLE IF NOT EXISTS ai5_scope(
 scope TEXT PRIMARY KEY, through INTEGER NOT NULL, docs TEXT NOT NULL, crc TEXT NOT NULL)"""


@dataclass(frozen=True)
class Grant:
    """Trusted host's extra restriction, never an expansion of Book permissions."""
    project: str
    world: str = 'real'
    include_unassigned: bool = False
    purpose: str = 'research'

    def __post_init__(self):
        _line(self.project, 96)
        require(self.world in ('real','fiction') and type(self.include_unassigned) is bool
                and self.purpose in ('research','method'), '请明确授权的项目、材料类型和用途。')

    def admits(self, note):
        partition = partitions(note)
        return partition == {self.project} or bool(
            self.include_unassigned and not partition and 'project' not in note.meta)

    def ident(self, b):
        return hash_text(['folio/1', b.identity, asdict(self)])


@dataclass(frozen=True)
class Sheet:
    page: Page
    anchor: dict
    source: str
    aliases: frozenset
    replaces: frozenset
    received: str
    active: tuple
    revision: int

    @property
    def eligible(self):
        return self.page.role in ('original','fiction')


@dataclass(frozen=True)
class Catalogue:
    grant: Grant
    sheets: tuple[Sheet,...]
    stamp: list
    token: str
    members: dict
    blocked: int
    future: int
    enumerated: int
    touched: int

    def differences(self, prior):
        return {s for s in self.members.keys() | prior.keys() if self.members.get(s) != prior.get(s)}


def _index(b, grant):
    scope = grant.ident(b)
    exists = b.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ai5_scope'").fetchone()
    row = b.db.execute('SELECT * FROM ai5_scope WHERE scope=?', (scope,)).fetchone() if exists else None
    expected = b.cp.get('ai5_indices',{}).get(scope)
    require((row is None and expected is None) or
            (row is not None and row['crc']==expected),'分区索引丢失或已被回滚。')
    if row is not None:
        through = row['through']
        require(0 < through <= b.seq and row['crc'] == hash_text(
            [scope,through,b.history[through-1],row['docs']]), '分区索引与批次不符。')
        index = parse_message(row['docs'])
        docs = set(index['docs'])
        retired = set(index['retired'])
        update = {d for e in b.history[through:] if e['op']=='sync' for d in e['change_hashes']}
    else:
        # First opt-in builds the partition from existing metadata once, not
        # by rereading every original for each opinion or for each search.
        docs, update, retired = set(), set(b.cp['files']), set()
    docs.difference_update(update)
    docs.update(d for d in update if d in b.cp['files'] and grant.admits(b.snap.notes[d]))
    require(docs <= b.cp['files'].keys() and all(grant.admits(b.snap.notes[d]) for d in docs),
            '项目分区已改变。')
    _retire_earlier_editions(b,grant,retired,row['through'] if row else 0)
    return docs, len(update), retired, row


def _retire_earlier_editions(b,grant,retired,through):
    """Veto only. An intervening official successor can disappear between reads.

    Use the prior side of signed changes, including a baseline removal with
    no original 'changed' event. No historical content becomes a candidate,
    a prompt, a licence to publish or evidence for a newer claim.
    """
    for event in b.history[through:]:
        if event['op']!='sync':
            continue
        for doc,(old,_) in event['change_hashes'].items():
            if not old:
                continue
            edition = b.archive.original(doc,event['previous_generation'],old)
            if ('supersedes' not in edition.meta or not grant.admits(edition) or
                    kind(edition)!=('fiction' if grant.world=='fiction' else 'original')):
                continue
            # A future notice that was deleted while still scheduled never
            # took effect. Passage of time after deletion cannot change this.
            when = validity(edition,date.fromisoformat(event['version'][2][1]))
            if when in ('expired','no_explicit_exclusion'):
                retired.update(key(b,i) for i in _prior_ids(edition))


def _record(b, grant, docs, retired, row):
    scope = grant.ident(b)
    body = canonical(dict(docs=sorted(docs),retired=sorted(retired)))
    if row is None or row['through'] != b.seq or row['docs'] != body:
        b.db.execute(INDEX)
        crc = hash_text([scope,b.seq,b.history[b.seq-1],body])
        b.cp.setdefault('ai5_indices',{})[scope] = crc
        b.db.execute('INSERT OR REPLACE INTO ai5_scope VALUES (?,?,?,?)',
                     (scope,b.seq,body,crc))


# Whole documents with tables, heading-dependent clauses and exceptions stay
# together. Otherwise only blank-line paragraph boundaries can form a page.
BOUND = re.compile(r'(?:[|｜]|^#|\[\^|脚注|表头|备注|例外|但[是凡]|除外|除非|上[述表页]|下[表页]|单位[：:]|注[：:]|'
                   r'\b(?:unless|except|footnote|table|units?)\b)', re.I|re.M)


def _prior_ids(note):
    raw = note.meta.get('supersedes', [])
    raw = [raw] if type(raw) is str else raw
    require(type(raw) is list and all(type(i) is str and i != note.doc_id for i in raw),
            '版本指向不明确。')
    return raw


def readable(b, ref):
    """The 520-character multi-line proof limit is separate from reader size.

    Validate each constituent through the unchanged proof guard, as well
    as the whole unit's visibility. Keep all physical lines when reading.
    """
    note = b.snap.notes[ref['doc_id']]
    text = text_of(b.snap, ref)
    a, z = ref['start'], ref['end']
    if a == z or len(text) <= 520:
        return _original(b, ref)
    if (not _can_show(b,note) or _hint(note) is None or period_check(note,ref)
            or not eligible_span(note,a,z) or markup_risks(note,a,z)
            or sensitive_text(text) or not b.permits_navigation([ref])):
        return False
    return all(_original(b, dict(note.anchor(i,i), relative_path=note.path))
               for i in range(a,z+1) if note.lines[i-1].strip())


def catalogue(b, grant, *, persist=False):
    """Within an existing bank transaction. No unlabelled access by default."""
    require(type(grant) is Grant and b.seq and not any(x.get('sync_gap') for x in b.history),
            '缺少连续批次或用途授权。')
    docs, touched, retired, index = _index(b, grant)
    days = received_days(b)
    now = b.version[2][1]
    revs = {}
    for i, event in enumerate(b.history, 1):
        if event['op'] == 'sync':
            for doc in event['changed']:
                revs[doc] = i
    eligible = []
    blocked = future = 0
    for doc in sorted(docs):
        note = b.snap.notes[doc]
        if generated(note) or len(note.lines) <= note.front_end:
            continue
        role = kind(note)
        if role == 'fiction' and grant.world != 'fiction' or role != 'fiction' and grant.world == 'fiction':
            continue
        if role == 'context':
            continue
        when = validity(note)
        if when == 'scheduled':
            future += 1
            continue
        # End of a replacing edition is not a grant to revive an old one.
        # Save only opaque predecessor identities, never withdrawn text.
        if when == 'expired' and _can_show(b,note) and role in ('original','fiction'):
            retired.update(key(b,d) for d in _prior_ids(note))
        if when in ('expired','superseded','retracted'):
            continue
        require(days.get(doc) and days[doc] <= now, '入库时间未知。')
        ref = lead(b,note) if role=='question' else whole(note)
        if not ref or role!='question' and not readable(b, ref):
            blocked += 1
            continue
        b.snap.verify(ref)
        replaces = _prior_ids(note) if role in ('original','fiction') else []
        retired.update(key(b,d) for d in replaces)
        eligible.append((doc, note, role, ref, replaces))
    if persist:
        _record(b,grant,docs,retired,index)
    pages = []
    members = {}
    for doc, note, role, ref, replaces in eligible:
        if key(b,doc) in retired:
            continue
        source = key(b,doc)
        version = revs.get(doc,1)
        members[source] = hash_text([b.cp['files'][doc],version,role])
        full = text_of(b.snap,ref)
        areas = [ref] if BOUND.search(full) or role=='question' else list(paragraphs(note,ref))
        origins = frozenset(hash_text(v) for v in _origins(
            note, {i:note.lines[i-1] for i in range(ref['start'],ref['end']+1)}))
        for area in areas:
            raw = text_of(b.snap,area)
            if not raw.strip():
                continue
            # Synced source names never become model labels. A preview counts
            # as exposure but never as a complete read or permission to cite.
            tag = 'r'+str(len(pages)+1)
            label = _hint(note) or ' '.join(raw.split())[:18]
            pages.append(Sheet(Page(tag, label, raw, role),area,source,origins,
                               frozenset(key(b,d) for d in replaces),days[doc],
                               tuple(_calendar(note) or (None,None)),version))
    token = hash_text([grant.ident(b), members, b.version[2][0], blocked, future])
    return Catalogue(grant,_families(pages),[b.seq,b.version],token,members,blocked,future,len(docs),touched)


def _families(sheets):
    """Resolve provenance transitively *before* selecting excerpts.

    Two cited leaves can still be copies through an uncited intermediate.
    Index aliases once rather than comparing every pair of documents.
    """
    parents = {}
    def root(value):
        parents.setdefault(value,value)
        while parents[value]!=value:
            parents[value] = parents[parents[value]]
            value = parents[value]
        return value
    for sheet in sheets:
        if not sheet.eligible:
            continue
        base = root(sheet.source)
        for label in sheet.aliases:
            parents[root(label)] = base
    return tuple(replace(s,aliases=s.aliases | {root(s.source)}) if s.eligible else s for s in sheets)


def exposed(b, grant, revision, sources):
    """A project move or withdraw-and-restore cannot revive a stale cached hint."""
    if not sources or not continuous(b,revision,sources):
        return False
    docs = {d for d in b.cp['files'] if key(b,d) in sources}
    for d in docs:
        n = b.snap.notes[d]
        if not grant.admits(n) or generated(n) or (
                (kind(n)=='fiction') != (grant.world=='fiction')):
            return False
    for change in b.history[revision:]:
        if change['op'] != 'sync':
            continue
        for d in docs.intersection(change['changed']):
            edition = b.archive.original(d,change['version'][0],change['change_hashes'][d][1])
            if not grant.admits(edition) or ((kind(edition)=='fiction') != (grant.world=='fiction')):
                return False
    return True


@dataclass(frozen=True)
class Reading:
    slots: int = 8
    chars: int = 640
    packs: int = 3
    whole: int = 0

    def __post_init__(self):
        for number, lo, hi in ((self.slots,1,80),(self.chars,1,12000),
                               (self.packs,1,10),(self.whole,0,12000)):
            require(type(number) is int and lo <= number <= hi, '无效的原件预算。')

    def group(self, pages):
        groups, omitted, current, used = [], [], [], 0
        for page in pages:
            n = len(page.text)
            if n > max(self.chars,self.whole):
                omitted.append(page.id)
                continue
            if current and (len(current) >= self.slots or n+used > self.chars):
                groups.append(current)
                current, used = [], 0
            if len(groups) >= self.packs:
                omitted.append(page.id)
                continue
            current.append(page)
            used += n
        if current:
            groups.append(current)
        return groups, omitted


def independent(sheets):
    """Connected components, not a count of quotations or a semantic judgement."""
    groups = []
    for sheet in sheets:
        if not sheet.eligible:
            continue
        names = set(sheet.aliases)
        keep = []
        for prior in groups:
            if names & prior:
                names.update(prior)
            else:
                keep.append(prior)
        groups = keep+[names]
    return len(groups)


def impact(cards, cat, changed, *, take=3, cold=1, full=False):
    """Mandatory dependency edges, two directions of lexical recall and a cold slot.

    No exclusion is an all-clear. The model decides relevance, including
    counterclaims. Never let a high similarity rewrite an opinion by itself.
    """
    require(type(take) is int and 0 <= take <= 80 and type(cold) is int and 0 <= cold <= 8
            and type(full) is bool, '复核范围无效。')
    changes = [s for s in cat.sheets if s.source in changed]
    required = changed | {i for s in changes for i in s.replaces}
    hard = {k for k,c in cards.items() if required.intersection(c['sources'])}
    queries = {k: terms(' '.join(c.get(f,'') for f in ('topic','check','risk'))) for k,c in cards.items()}
    vectors = {s.page.id: terms(s.page.label+' '+s.page.text) for s in cat.sheets}
    def index(rows):
        posting = defaultdict(list)
        if take and changes:
            for identity,features in rows.items():
                for word in features:
                    posting[word].append(identity)
        return posting
    def top(words,posting):
        hits = Counter(i for word in words for i in posting.get(word,()))
        return sorted(hits,key=lambda i:(-hits[i],i))[:take]
    opinions = index({k:v for k,v in queries.items() if k not in hard})
    originals = index(vectors)
    forward, reverse = set(), set()
    for sheet in changes:
        forward.update(top(vectors[sheet.page.id],opinions))
    ids = {s.page.id for s in changes}
    for k, search in queries.items():
        if k in hard or not cards[k].get('open'):
            continue
        if ids.intersection(top(search,originals)):
            reverse.add(k)
    rest = cards.keys() - hard - forward - reverse
    # Stable across restored banks. Bank-specific paths and IDs are never
    # a tie breaker in a paired experiment.
    seed = hash_text([cat.grant.project,sorted(ids)])
    rare = set(sorted(rest, key=lambda k:(cards[k].get('through',0),hash_text([seed,k])))[:cold])
    selected = set(cards) if full else hard | forward | reverse | rare
    return dict(hard=sorted(hard), forward=sorted(forward), reverse=sorted(reverse), cold=sorted(rare),
                selected=sorted(selected), deferred=sorted(cards.keys()-selected),
                listed=len(cards), indexed=len(vectors), changed=len(changes), full=full)
