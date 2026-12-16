"""Veto a proposed separation when another source links the two objects.

The index is private to a single review request and its current snapshot.
Its absence never licenses an approval. It is used only after the direct
proof and every sentence of the new file qualify for explicit review.
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
import re
from urllib.parse import unquote

from .association import _allowed
from .changefeed import _can_show
from .language import cn_int, norm
from .facets42 import _SPACE
from .links import _refs, _UNESCAPE
from .impact import _RISKY
from .neutrality import linked_condition
from .transfer import tokens

# Broader than the input grammar for booking a room. Numbered references
# may be abbreviated, split over a title and body or spelled differently.
_NUM=r'[0-9〇零一二两三四五六七八九十百千壹贰叁肆伍陆柒捌玖拾]+'
_ID=re.compile(rf'({_NUM})(?:号|號|室|房|间|厅|场|#)|(?:编号|#)(?:为)?({_NUM})')
_LIST=re.compile(rf'((?:{_NUM}[、,及和与])+{_NUM})(?:号|號|室|房|间|厅|场|#)')
_RANGE=re.compile(rf'({_NUM})(?:号|號)?(?:至|到|[-~—])第?({_NUM})(?:号|號|室|房|间|厅|场|#)')
_SUFFIX=re.compile(rf'{_SPACE}(?:第|编号|号|#)?({_NUM})')
_MONEY=str.maketrans('〇壹贰叁肆伍陆柒捌玖拾','零一二三四五六七八九十')
_ALL=re.compile(r'所有|任一|任意|任何|每(?:间|个|处|项)|全部|全体|全馆|各(?:间|项)|统一|其余|其他|其它|剩余|共用|联动|连带|通用|默认|关联|相邻')
_MARKS=re.compile(r'[\s*_\x60\[\]【】]+')
_CACHE=object()


def number(raw):
    value=cn_int(raw.translate(_MONEY))
    if not value.isdecimal() or len(value)>4:
        return '*'
    return str(int(value))


def mentions(raw):
    ids={number(a or b) for a,b in _ID.findall(raw)}
    ids.update(number(n) for n in _SUFFIX.findall(raw))
    for group in _LIST.findall(raw):
        ids.update(number(n) for n in re.findall(_NUM,group))
    for a,b in _RANGE.findall(raw):
        first,last=number(a),number(b)
        if '*' in (first,last) or not 0<=int(last)-int(first)<=100:
            ids.add('*')
        else:
            ids.update(str(i) for i in range(int(first),int(last)+1))
    return ids


@dataclass(frozen=True)
class Dossier:
    doc:str
    raw:str
    content:str
    units:frozenset
    aliases:frozenset


def dossier(note):
    full=norm('\n'.join((note.path, note.title, *note.lines)))
    # Names only, never dereference a URL or open a linked file. A link
    # can veto a clearance even when its displayed label hides the name.
    keys=set()
    for line in full.splitlines():
        for ref in _refs(line):
            name=ref.target.split('|',1)[0].removesuffix('\\') if ref.syntax=='wiki' else ref.target
            path=norm(unquote(_UNESCAPE.sub(r'\1',name.partition('#')[0]))).strip().removesuffix('.md')
            if path:
                keys.update((path, path.rsplit('/',1)[-1]))
    keys.update(x for x in (norm(note.doc_id),norm(note.path).removesuffix('.md')) if x)
    # Do not join a title ending in a numeral to the first amount
    # in a different line. Keep a union of possible references when
    # punctuation split the classifier away from its number.
    raw='\n'.join(_MARKS.sub('',line) for line in full.splitlines())
    content=norm('\n'.join((str(note.meta.get('title','')),*note.lines[note.front_end:])))
    return Dossier(note.doc_id,raw,content,frozenset(mentions(raw)|mentions(raw.replace('\n',''))),frozenset(keys-{''}))


def _snapshot(book,cache):
    if _CACHE not in cache:
        records=[]
        for note in book.snap.notes.values():
            if not _allowed(note,book.domain,book.snap.space):
                continue
            # Do not decide independence by silently dropping a missing
            # part of today's admissible evidence. Never expose its contents.
            if not _can_show(book,note):
                cache[_CACHE]=None
                return None
            records.append(dossier(note))
        cache[_CACHE]=records
    return cache[_CACHE]


def _path(records,roots,ends):
    """Return one deterministic shortest chain for a human to inspect."""
    by_key=defaultdict(list)
    for doc in sorted(records):
        for key in records[doc]:
            by_key[key].append(doc)
    visited={s:None for s in roots}
    todo=deque(sorted(roots))
    while todo:
        doc=todo.popleft()
        if doc in ends:
            path=[]
            while doc is not None:
                path.append(doc)
                doc=visited[doc]
            return list(reversed(path))
        for key in sorted(records[doc]):
            for adjacent in by_key.pop(key,()):
                if adjacent not in visited:
                    visited[adjacent]=doc
                    todo.append(adjacent)
    return []


def relevant(book,cache,d,eligible,proposal,current,root):
    """Return blocking source IDs internally, or None for incomplete access."""
    records=_snapshot(book,cache)
    if records is None:
        return None
    endpoints={r.doc:r for r in records if r.doc in (current,root)}
    if len(endpoints)!=2:
        return None
    records=[r for r in records if r.doc not in endpoints]
    if not records:
        return []
    _,unit,_,_=eligible
    original=norm(d['statement']).removeprefix(norm(d['scope']))
    core=tokens(original)|tokens(d['topic'])
    actor={norm(s) for s in (d['subject'],*d.get('aliases',())) if s}
    # File labels are only pointers to possible links. They cannot prove
    # a subject, a permission, a denial or the validity of an assertion.
    graph={r.doc:{('link',x) for x in r.aliases} for r in records}
    # The catalogue already resolves aliases, relative paths and escaping.
    # Keep only in-domain intermediates. Name hints above also cover broken
    # heading references, but can never override a resolved edge.
    links=book.ws.engine.graph
    if links is None:
        return None
    root_links=set(links.neighbors(root))
    current_links=set(links.neighbors(current))
    ends=set()
    seeds=set()
    warnings=set()
    goal=set()
    numbers=set()
    if unit:
        numbers.add(number(unit['ordinal']))
        for _,kind,what in proposal.activities:
            if kind=='numbered_resource':
                goal.update(mentions(norm(what)))
    other=set().union(*(tokens(what) for _,kind,what in proposal.activities
                         if kind!='numbered_resource'))
    # A service is more than its object. E.g. a registration requirement
    # can activate a suspension in another file without naming the object.
    # The subject alone is common to both services and proves no link.
    service=any(kind=='other_service' for _,kind,_ in proposal.activities)
    if service:
        # Do not create a bigram between the end of the institution name
        # and the beginning of its audience (e.g. 校 + 普通会员).
        content=endpoints[current].content.replace(norm(d['subject']),' ')
        other |= tokens(content) - tokens(d['scope']) - core
    prefix=original.split(unit['ordinal']+'号',1)[0] if unit else ''
    aspects=tokens(prefix)
    for row in records:
        keys=graph[row.doc]
        for other_doc in links.neighbors(row.doc):
            if other_doc in graph:
                keys.add(('edge',*sorted((row.doc,other_doc))))
        if row.doc in root_links or row.aliases & endpoints[root].aliases:
            seeds.add(row.doc)
        linked=row.doc in current_links or bool(row.aliases & endpoints[current].aliases)
        if linked:
            ends.add(row.doc)
            if any(x in row.raw for x in core) or _ALL.search(row.raw):
                seeds.add(row.doc)
            elif _RISKY.search(row.raw) or linked_condition(row.content):
                # If there is a specific chain to the decision, return it
                # rather than truncating the explanation to this last hop.
                warnings.add(row.doc)
        if unit:
            keys.update(('resource',x) for x in row.units)
            if row.units & numbers:
                seeds.add(row.doc)
            if goal and (row.units & goal or '*' in row.units):
                ends.add(row.doc)
                # A rule on the changed room can affect a whole class of
                # bookings, without repeating the original room number.
                if any(x in row.raw for x in aspects) or _ALL.search(row.raw):
                    seeds.add(row.doc)
            if goal and unit['type'] in row.raw and (_ALL.search(row.raw) or '*' in row.units):
                # An unbound class-wide rule cannot be excluded by different ordinals.
                seeds.add(row.doc)
                ends.add(row.doc)
        if other:
            same_actor=any(x in row.raw for x in actor)
            if any(x in row.raw for x in core) or same_actor and _ALL.search(row.raw):
                seeds.add(row.doc)
                if service and same_actor and linked_condition(row.content):
                    ends.add(row.doc)
            if any(x in row.raw for x in other):
                ends.add(row.doc)
    fallback=sorted(warnings)[:1]
    if not seeds or not ends:
        return fallback
    # Prefer exact references. Only if both endpoints were separately
    # identified, check possible natural names (e.g. a shared tariff).
    # Shared text can only prevent restoration, never endorse a match.
    chain=_path(graph,seeds,ends)
    if chain:
        return chain
    common=core|tokens(' '.join(actor))|tokens(d['scope'])
    for row in records:
        graph[row.doc].update(('term',t) for t in tokens(row.content)-common)
    return _path(graph,seeds,ends) or fallback
